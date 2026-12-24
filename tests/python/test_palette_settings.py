"""Palette Settings (PALETTES; maintainer, 2026-12-14, approved on the
canvas): the View tab's one Palettes button and its dialog. Each palette
has a box that opens or closes it, a mode (a tab, stacked, floating; the
command line at the bottom or floating) and a place in one order, set by
dragging its row; a stacked palette's title folds it to its title bar."""

from pathlib import Path

import pytest
from docked_palettes import docked_palettes
from PySide6.QtCore import QEvent, QPoint, QPointF, QRect, QSettings, Qt
from PySide6.QtGui import QDragLeaveEvent, QDragMoveEvent, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDockWidget, QMainWindow, QWidget
from pytestqt.qtbot import QtBot
from ribbon_groups import ribbon_groups
from test_auto_hide import make_window
from test_commands import FakeUi, harness
from ui_fakes import QuietUi

from arqstudiocad.events import CommandCancelled
from arqstudiocad.i18n import set_language
from arqstudiocad.ui.auto_hide import PanelTitleBar
from arqstudiocad.ui.main_window import MainWindow
from arqstudiocad.ui.palette_layout import (
    BOTTOM,
    DOCKED,
    FLOAT,
    LEFT,
    RIGHT,
    STACK,
    TAB,
    TOP,
    docked_at,
    merged,
    place_floating,
    separator_at,
    tab_order,
)
from arqstudiocad.ui.palettes_dialog import FAINT, MODE, NAME, TAG, PaletteSettingsDialog


def dialog_of(window: MainWindow) -> PaletteSettingsDialog:
    assert window.show_palettes()
    dialog = window.palettes_dialog
    assert dialog is not None
    return dialog


def checked(dialog: PaletteSettingsDialog) -> list[str]:
    return [
        name
        for name, item in dialog.items.items()
        if item.checkState(NAME) == Qt.CheckState.Checked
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
    groups = {g.group.name: g for g in ribbon_groups(window)}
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
    assert all(not dialog.items[n].icon(NAME).isNull() for n in dialog.order()), "each its icon"
    assert list(dialog.mode_buttons["layers"]) == [TAB, STACK, FLOAT]
    assert list(dialog.mode_buttons["command_line"]) == [DOCKED, FLOAT]
    pressed = {
        n: [m for m, b in bs.items() if b.isChecked()] for n, bs in dialog.mode_buttons.items()
    }
    assert pressed == {
        "layers": [TAB],
        "properties": [TAB],
        "blocks": [TAB],
        "budget": [TAB],
        "history": [STACK],
        "command_line": [DOCKED],
    }
    set_language("es")
    try:
        dialog.retranslate()
        assert dialog.windowTitle() == "Configuración de paletas"
        texts = [b.text() for b in dialog.mode_buttons["layers"].values()]
        assert texts == ["Pestaña", "Apilada", "Flotante"]
        assert dialog.mode_buttons["command_line"][DOCKED].text() == "Acoplada"
    finally:
        set_language("en")


def test_marking_opens_in_front_and_unmarking_passes_the_front(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    item = dialog.items["blocks"]
    item.setCheckState(NAME, Qt.CheckState.Checked)
    assert not window.blocks_panel.isHidden() and dialog.front == "blocks"
    assert tabs(window)[0] == "layers" and item.text(TAG) == "In front"
    assert window.blocks_panel.visibleRegion().isEmpty() is False, "raised among its tabs"
    item.setCheckState(NAME, Qt.CheckState.Unchecked)
    assert window.blocks_panel.isHidden()
    assert dialog.front == "layers", "the first open one takes the front"
    assert dialog.items["layers"].text(TAG) == "In front"
    assert item.text(TAG) == ""


def test_a_double_click_brings_a_closed_palette_to_the_front(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    dialog.list.itemDoubleClicked.emit(dialog.items["budget"], 0)
    assert not window.budget_panel.isHidden() and dialog.front == "budget"
    assert dialog.items["budget"].checkState(NAME) == Qt.CheckState.Checked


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
    dialog.set_mode("command_line", DOCKED)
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


def test_folded_palettes_keep_their_side_as_wide_and_let_it_widen(qtbot: QtBot) -> None:
    # Maintainer, 2026-12-14: folded, a stacked palette's side could be
    # made no wider, held to its title's width.
    window = roomy_window(qtbot)
    dialog = dialog_of(window)
    for name in ("layers", "properties"):
        dialog.set_mode(name, STACK)
    settle(qtbot)
    before = window.side_size(RIGHT)
    assert before is not None
    for dock in docked_at(window, RIGHT):
        window.auto_hide.fold(dock, True)
    settle(qtbot)
    assert window.side_size(RIGHT) == before, "as wide as it was"
    dialog._set_side_size(RIGHT, before + 60)
    settle(qtbot)
    assert window.side_size(RIGHT) == before + 60, "and wider still"
    assert all(d.width() == before + 60 for d in docked_at(window, RIGHT))


def test_a_stacked_palette_folds_to_its_title_and_stays_open(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    history, layers = window.history_panel, window.layers_panel
    assert not bar(history).fold.isHidden(), "stacked at first: the arrow"
    assert bar(layers).fold.isHidden(), "among tabs: none"
    assert bar(history).fold.toolTip() == "Collapse"
    bar(history).fold.click()
    contents = history.widget()
    assert contents is not None and contents.maximumHeight() == 0, "no taller"
    assert history.maximumHeight() <= bar(history).sizeHint().height() + 2
    assert bar(history).fold.toolTip() == "Expand"
    assert window.palette_open(history), "folded, still open"
    dialog = dialog_of(window)
    assert "history" in checked(dialog)
    bar(history).fold.click()
    assert contents.maximumHeight() > 1000 and history.maximumHeight() > 1000
    bar(history).fold.click()
    dialog.set_mode("history", TAB)
    assert contents.maximumHeight() > 1000, "a tab opens again"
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
    assert dialog.list.itemWidget(dialog.items["properties"], MODE) is not None, "its modes again"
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


# As the approved boards draw it (2026-12-14)


def test_rows_look_as_the_boards(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    header = dialog.list.headerItem()
    assert header is not None and (header.text(NAME), header.text(MODE)) == ("Palette", "Mode")
    assert dialog.items["layers"].text(0) == "\u283f", "the grip"
    rows = {name: row for row, name in enumerate(dialog.order())}
    opened = {rows[n] for n in ("layers", "properties", "history", "command_line")}
    assert dialog.list.open_rows == opened, "open rows framed"
    dialog.bring_to_front("properties")
    assert dialog.list.front_row == rows["properties"], "the front one ringed"
    assert dialog.items["properties"].text(TAG) == "In front"
    assert dialog.mode_faint["blocks"].opacity() == FAINT, "a closed palette's modes faint"
    assert dialog.mode_faint["layers"].opacity() == 1.0
    assert not dialog.list.showDropIndicator(), "the orange line instead"
    set_language("es")
    try:
        dialog.retranslate()
        assert (header.text(NAME), header.text(MODE)) == ("Paleta", "Modo")
        assert dialog.items["properties"].text(TAG) == "al frente"
    finally:
        set_language("en")


def test_the_front_palette_has_the_focus_and_the_focus_the_front(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    dialog.bring_to_front("properties")
    assert window.auto_hide.active_panel() is window.properties_panel, "its title orange"
    window.auto_hide.mark_active(window.history_panel)  # the user works in History
    assert dialog.front == "history" and dialog.items["history"].text(TAG) == "In front"
    assert dialog.items["properties"].text(TAG) == ""


def test_a_dragged_row_shows_where_it_lands(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    dialog.show()
    qtbot.waitExposed(dialog)
    rect = dialog.list.visualItemRect(dialog.items["blocks"])
    mime = dialog.list.mimeData([dialog.items["layers"]])
    assert mime is not None
    for y, line in ((rect.top() + 2, rect.top()), (rect.bottom() - 2, rect.bottom())):
        move = QDragMoveEvent(
            QPoint(rect.center().x(), y),
            Qt.DropAction.MoveAction,
            mime,
            Qt.MouseButton.LeftButton,
            Qt.KeyboardModifier.NoModifier,
        )
        dialog.list.dragMoveEvent(move)
        assert dialog.list.drop_line == line
    dialog.list.dragLeaveEvent(QDragLeaveEvent())
    assert dialog.list.drop_line is None


def test_the_modes_follow_the_theme(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    widget = dialog.list.itemWidget(dialog.items["layers"], MODE)
    assert widget is not None
    window.change_theme("dark")
    assert "#1e1e20" in widget.styleSheet(), "the dark theme's base"
    window.change_theme("light")
    assert "#ffffff" in widget.styleSheet()
    window.change_theme("dark")  # as the other tests expect it


# Palette Layout (ADR 0058 delivery 1)


def settle(qtbot: QtBot) -> None:
    """The window's layout done, as after the user's change."""
    qtbot.wait(50)


def steady_height(qtbot: QtBot, widget: QWidget) -> int:
    """``widget``'s height once the window's layout stops changing it: a
    slow machine (macOS CI) may still be laying out after ``settle``."""
    heights = [widget.height()]

    def still() -> bool:
        qtbot.wait(50)
        heights.append(widget.height())
        return heights[-1] == heights[-2]

    qtbot.waitUntil(still, timeout=3000)
    return heights[-1]


def test_two_pages(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    titles = [dialog.pages.tabText(i) for i in range(dialog.pages.count())]
    assert titles == ["Palette Layout", "Custom Palettes"]
    assert dialog.pages.currentIndex() == 0
    set_language("es")
    try:
        dialog.retranslate()
        assert dialog.pages.tabText(0) == "Distribución de paletas"
        assert [b.text() for b in dialog.location_buttons["layers"].values()] == [
            "Der",
            "Izq",
            "Sup",
            "Inf",
        ]
        assert dialog.location_buttons["layers"][LEFT].toolTip() == "Izquierda"
    finally:
        set_language("en")


def test_a_side_puts_the_palette_there(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    assert list(dialog.location_buttons["command_line"]) == [TOP, BOTTOM]
    assert dialog.location_buttons["layers"][RIGHT].isChecked()
    dialog.set_location("history", LEFT)
    history = window.history_panel
    assert window.dockWidgetArea(history) == Qt.DockWidgetArea.LeftDockWidgetArea
    assert window.palette_location(history) == LEFT
    assert dialog.location_buttons["history"][LEFT].isChecked()
    assert window.dockWidgetArea(window.layers_panel) == Qt.DockWidgetArea.RightDockWidgetArea
    dialog.set_location("command_line", TOP)
    assert window.dockWidgetArea(window.command_window) == Qt.DockWidgetArea.TopDockWidgetArea
    dialog.set_location("properties", BOTTOM)
    properties = window.properties_panel
    assert window.dockWidgetArea(properties) == Qt.DockWidgetArea.BottomDockWidgetArea
    assert not window.tabifiedDockWidgets(properties), "alone there: no tabs"


def test_a_floating_palette_keeps_where_it_docks(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    layers = window.layers_panel
    dialog.set_mode("properties", FLOAT)  # behind Layers, beyond the window
    assert window.geometry().contains(window.properties_panel.frameGeometry().topLeft()), (
        "floated over the viewport, where it is seen"
    )
    dialog.set_mode("layers", FLOAT)
    dialog.set_location("layers", LEFT)
    assert layers.isFloating(), "still floating"
    assert window.palette_location(layers) == LEFT
    assert dialog.location_faint["layers"].opacity() == FAINT, "faint while floating"
    dialog.set_mode("layers", TAB)
    assert not layers.isFloating()
    assert window.dockWidgetArea(layers) == Qt.DockWidgetArea.LeftDockWidgetArea
    assert dialog.location_faint["layers"].opacity() == 1.0


def test_the_front_stays_in_front_when_palettes_move(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    dialog.bring_to_front("properties")
    dialog.set_location("history", LEFT)
    assert dialog.front == "properties"
    settle(qtbot)
    assert window.properties_panel in docked_at(window, RIGHT), "its tab in front"


def roomy_window(qtbot: QtBot, settings: QSettings | None = None) -> MainWindow:
    """A window wide enough for a side to change: with Windows' wider
    fonts, Layers needs 318 pixels and the rest of 1100 leaves 338. It has
    its size before it is first shown, as the program's window: an
    arrangement kept is put back at that size, not clamped to a smaller
    one."""
    ui = QuietUi()
    window = MainWindow(settings, ui=ui)
    ui.panel_for = window.show_panel
    qtbot.addWidget(window)
    window.resize(1600, 800)
    window.show()
    qtbot.waitExposed(window)
    docked_palettes(window)
    settle(qtbot)
    return window


def side_range(qtbot: QtBot, window: MainWindow, side: str) -> tuple[int, int]:
    """How thin and how thick ``side`` may be in this window: its palettes
    at their least, or the viewport and the others at theirs. A window on
    a small screen (Windows CI) has less room. The side is left as it
    was."""
    before = window.side_size(side) or 0
    found = []
    for size in (1, 5000):
        window.set_side_size(side, size)
        settle(qtbot)
        found.append(window.side_size(side) or 0)
    window.set_side_size(side, before)
    settle(qtbot)
    return found[0], found[1]


def test_sides_keep_their_thickness_and_share_their_length(qtbot: QtBot) -> None:
    window = roomy_window(qtbot)
    dialog = dialog_of(window)
    settle(qtbot)
    least, most = side_range(qtbot, window, RIGHT)
    assert most - least > 40, f"room to change: {least} to {most}"
    target = (least + most) // 2
    window.set_side_size(RIGHT, target)
    settle(qtbot)
    assert abs((window.side_size(RIGHT) or 0) - target) <= 2
    # Properties, whose least height leaves room to share (Blocks needs
    # more than a third of this window).
    dialog.set_mode("properties", STACK)
    settle(qtbot)
    assert abs((window.side_size(RIGHT) or 0) - target) <= 2, "kept"
    heights = [d.height() for d in docked_at(window, RIGHT)]
    assert len(heights) == 3 and max(heights) - min(heights) <= 40, heights
    text = dialog.sizes.text()
    assert f"Right: {window.side_size(RIGHT)} px" in text and "Top: \u2014" in text


def test_a_side_newly_filled_takes_its_default(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    dialog.set_location("history", LEFT)
    settle(qtbot)
    size = window.side_size(LEFT)
    assert size == min(300, side_range(qtbot, window, LEFT)[1]), "300, room allowing"
    assert window.side_size(TOP) is None


def test_the_separators_along_a_side_do_not_move(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    settle(qtbot)
    first, _second = docked_at(window, RIGHT)
    gap = QPoint(first.geometry().center().x(), first.geometry().bottom() + 2)
    assert separator_at(window, gap) == RIGHT
    assert separator_at(window, first.geometry().center()) is None
    before = steady_height(qtbot, first)
    for kind in (QEvent.Type.MouseButtonPress, QEvent.Type.MouseMove):
        event = QMouseEvent(
            kind,
            QPointF(gap),
            QPointF(window.mapToGlobal(gap)),
            Qt.MouseButton.LeftButton
            if kind == QEvent.Type.MouseButtonPress
            else Qt.MouseButton.NoButton,
            Qt.MouseButton.LeftButton
            if kind == QEvent.Type.MouseButtonPress
            else Qt.MouseButton.NoButton,
            Qt.KeyboardModifier.NoModifier,
        )
        assert window.fixed_separators.eventFilter(window, event), "taken here"
    QTest.mousePress(window, Qt.MouseButton.LeftButton, pos=gap)
    QTest.mouseMove(window, gap + QPoint(0, 80))
    QTest.mouseRelease(window, Qt.MouseButton.LeftButton, pos=gap + QPoint(0, 80))
    assert steady_height(qtbot, first) == before


def test_folding_is_for_the_sides_only(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    assert not bar(window.history_panel).fold.isHidden()
    dialog.set_location("history", BOTTOM)
    assert bar(window.history_panel).fold.isHidden(), "across the bottom: no fold"


def drag(qtbot: QtBot, widget: QWidget, start: QPointF, end: QPointF) -> None:
    QTest.mousePress(widget, Qt.MouseButton.LeftButton, pos=start.toPoint())
    QTest.mouseMove(widget, end.toPoint())
    QTest.mouseRelease(widget, Qt.MouseButton.LeftButton, pos=end.toPoint())


def test_the_preview_sets_a_side_thickness(qtbot: QtBot) -> None:
    window = roomy_window(qtbot)
    dialog = dialog_of(window)
    dialog.show()
    qtbot.waitExposed(dialog)
    settle(qtbot)
    preview = dialog.preview
    before = window.side_size(RIGHT) or 0
    least, most = side_range(qtbot, window, RIGHT)
    assert most - least > 40, "room to change"
    # Toward the middle of the range, in the preview's pixels: wider is to
    # the left.
    moved = round(((least + most) // 2 - before) * preview.scale())
    assert abs(moved) >= 3, "a drag the preview can show"
    edge = preview.edge(RIGHT)
    assert edge is not None
    start = edge.center()
    drag(qtbot, preview, start, start - QPointF(moved, 0))
    settle(qtbot)
    grown = round(moved / preview.scale())
    assert abs((window.side_size(RIGHT) or 0) - (before + grown)) <= 4


def test_the_preview_moves_and_sizes_a_floating_palette(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    dialog.set_mode("layers", FLOAT)
    layers = window.layers_panel
    layers.setGeometry(window.geometry().x() + 300, window.geometry().y() + 250, 260, 300)
    dialog.show()
    qtbot.waitExposed(dialog)
    settle(qtbot)
    preview = dialog.preview
    size = layers.size()
    corner = preview.corner(layers).center()
    drag(qtbot, preview, corner, corner + QPointF(10, 10))
    grown = round(10 / preview.scale())
    assert abs(layers.width() - (size.width() + grown)) <= 3
    assert abs(layers.height() - (size.height() + grown)) <= 3
    place = layers.pos()
    title = preview.title(layers).center()
    drag(qtbot, preview, title, title + QPointF(-10, 0))
    assert abs(layers.pos().x() - (place.x() - round(10 / preview.scale()))) <= 3


def test_reset_puts_every_palette_back(qtbot: QtBot) -> None:
    window = make_window(qtbot)
    dialog = dialog_of(window)
    dialog.set_location("history", LEFT)
    dialog.set_mode("layers", FLOAT)
    dialog.set_location("command_line", TOP)
    dialog.reset.click()
    assert window.layers_panel.isFloating(), "floating at first (2026-12-14)"
    assert window.palette_location(window.history_panel) == RIGHT
    assert window.palette_mode(window.history_panel) == TAB
    assert window.palette_location(window.command_window) == BOTTOM
    assert dialog.location_buttons["history"][RIGHT].isChecked()


def test_at_first_palettes_are_tabs_but_layers_and_budget_float(qtbot: QtBot) -> None:
    # Maintainer, 2026-12-14: the window as a new user first sees it.
    window = MainWindow(ui=QuietUi())
    qtbot.addWidget(window)
    window.resize(1100, 700)
    window.show()
    qtbot.waitExposed(window)
    layers, budget = window.layers_panel, window.budget_panel
    assert layers.isFloating() and not layers.isHidden()
    assert budget.isFloating() and budget.isHidden(), "closed, as before"
    central = window.centralWidget()
    assert central is not None
    viewport = QRect(central.mapToGlobal(QPoint(0, 0)), central.size())
    assert viewport.contains(layers.geometry()), "over the viewport, within it"
    assert tabs(window) == ["properties", "history"]
    assert window.palette_mode(window.blocks_panel) == TAB
    assert window.palette_location(window.blocks_panel) == RIGHT
    assert window.palette_mode(window.command_window) == DOCKED
    # The workspace's reset puts back the same.
    window.set_palette_mode(layers, TAB)
    assert not layers.isFloating()
    window.workspaces.reset()
    assert layers.isFloating()


def test_sides_are_kept(qtbot: QtBot, tmp_path: Path) -> None:
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = make_window(qtbot, settings)
    dialog = dialog_of(window)
    dialog.set_mode("history", FLOAT)
    dialog.set_location("history", LEFT)
    again = make_window(qtbot, settings)
    assert again._palette_locations["history"] == LEFT


def test_a_palette_made_floating_fits_inside_the_viewport(qtbot: QtBot) -> None:
    window = QMainWindow()
    central = QWidget()
    window.setCentralWidget(central)
    qtbot.addWidget(window)
    window.resize(500, 360)
    window.show()
    qtbot.waitExposed(window)
    viewport = QRect(central.mapToGlobal(QPoint(0, 0)), central.size())
    for index in range(2):
        dock = QDockWidget(window)
        dock.setWidget(QWidget())
        place_floating(window, dock, index)
        margin = 40 + 30 * index
        assert viewport.adjusted(margin, margin, -margin, -margin).contains(dock.geometry())


def test_what_the_user_leaves_is_kept_without_quitting(qtbot: QtBot, tmp_path: Path) -> None:
    # Maintainer, 2026-12-14: sizes, modes and sides kept at once, in the
    # workspace's arrangement, even if the program never quits normally.
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.Format.IniFormat)
    window = roomy_window(qtbot, settings)
    dialog = dialog_of(window)
    dialog.set_mode("properties", STACK)
    dialog.set_location("history", LEFT)
    dialog.set_mode("layers", FLOAT)
    settle(qtbot)
    window.set_side_size(RIGHT, 380)
    window.set_side_size(LEFT, 250)
    window.layers_panel.resize(400, 500)
    settle(qtbot)
    assert (window.side_size(RIGHT), window.side_size(LEFT)) == (380, 250)
    qtbot.waitUntil(lambda: not window.arrangement_watcher.timer.isActive())
    settings.sync()
    # No close: as if the program stopped here.
    again = roomy_window(qtbot, settings)
    assert again.arrangement_restored
    assert again.side_size(RIGHT) == 380 and again.side_size(LEFT) == 250
    assert again.palette_mode(again.properties_panel) == STACK
    assert again.palette_location(again.history_panel) == LEFT
    assert again.layers_panel.isFloating() and again.layers_panel.size().toTuple() == (400, 500)
